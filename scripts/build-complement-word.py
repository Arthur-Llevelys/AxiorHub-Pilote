"""5.6.126 (lot WR, D1) : construit le paquet publié du complément Word, à joindre à la publication GitHub de la version.

Usage : python scripts/build-complement-word.py DOSSIER_DE_SORTIE VERSION

Écrit ``axiorhub-complement-word-<version>.zip`` et ``.sha256`` (format « empreinte *nom ») ; la signature ``.sig`` est faite par l'auteur
(``ssh-keygen -Y sign -n axiorhub-release``), comme pour les installateurs. Le paquet ne contient aucun programme : le modèle du manifeste
et une notice (``agent/complement_word56126.py``).
"""
import hashlib
from pathlib import Path
import sys

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from agent import complement_word56126 as CW   # noqa: E402

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sortie, version = Path(sys.argv[1]), sys.argv[2]
    sortie.mkdir(parents=True, exist_ok=True)
    nom = CW.PAQUET.format(v=version)
    raw = CW.construire_paquet(version)
    (sortie / nom).write_bytes(raw)
    (sortie / (nom + '.sha256')).write_text('%s *%s\n' % (hashlib.sha256(raw).hexdigest(), nom), encoding='utf-8', newline='\n')
    print(nom, len(raw), 'octets')
