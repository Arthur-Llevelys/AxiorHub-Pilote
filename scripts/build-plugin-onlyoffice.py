"""5.6.126 (lot OO) : construit le paquet publié du panneau AxiorHub pour ONLYOFFICE et Euro-Office, à joindre à la publication GitHub.

Usage : python scripts/build-plugin-onlyoffice.py DOSSIER_DE_SORTIE VERSION

Écrit ``axiorhub-plugin-onlyoffice-<version>.plugin`` (archive zip, fichiers à la racine) et ``.sha256`` (format « empreinte *nom ») ; la
signature ``.sig`` est faite par l'auteur (``ssh-keygen -Y sign -n axiorhub-release``), comme pour les installateurs. Le paquet ne contient
que la page du panneau, son script d'insertion, la configuration du plugin et une notice (``agent/onlyoffice56126.py``).
"""
import hashlib
from pathlib import Path
import sys

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from agent import onlyoffice56126 as OO   # noqa: E402

if __name__ == '__main__':
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sortie, version = Path(sys.argv[1]), sys.argv[2]
    sortie.mkdir(parents=True, exist_ok=True)
    nom = OO.PAQUET.format(v=version)
    raw = OO.construire_paquet(version)
    (sortie / nom).write_bytes(raw)
    (sortie / (nom + '.sha256')).write_text('%s *%s\n' % (hashlib.sha256(raw).hexdigest(), nom), encoding='utf-8', newline='\n')
    print(nom, len(raw), 'octets')
