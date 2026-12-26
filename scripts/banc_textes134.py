"""5.6.134 : les textes de loi d'un dossier du banc, avec leurs textes compagnons, comme le logiciel les lirait à la source. Rien ne sort du poste."""
import json
from pathlib import Path

RACINE = Path(__file__).resolve().parents[1]


def textes(cas, droit):
    from agent.compagnons134 import completer
    connus = {**json.loads((RACINE / 'bench' / 'public56134' / 'dossiers.json').read_text(encoding='utf-8'))['compagnons'], **droit}

    def fiche(n, x):
        return {'id': 'D%d' % n, 'titre': x['titre'], 'texte': x['texte'], 'reference': x['titre'], 'url': '', 'sur': True, 'message': ''}

    def lire(refs, deja):
        cles = [k for k in (''.join(c for c in str(r['numero']) if c.isalnum() or c == '-').upper() for r in refs) if k in connus]
        return [fiche(deja + n, connus[k]) for n, k in enumerate(cles, 1)]
    return completer([fiche(n, droit[r]) for n, r in enumerate(cas['droit'], 1)], lire, 20_000)
