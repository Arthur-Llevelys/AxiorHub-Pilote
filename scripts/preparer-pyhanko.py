#!/usr/bin/env python3
"""5.6.121 (lot P12, SG6) : prépare, au moment de la CONSTRUCTION, les roues Linux de pyHanko portées par le paquet Debian du serveur.

    python3 scripts/preparer-pyhanko.py DOSSIER [--architectures x86_64,aarch64]
    python3 scripts/build-deb.py SORTIE.deb --archive axiorhub-mail-agent-X.Y.Z.tar.gz --pyhanko DOSSIER

Pour chaque ligne de ``scripts/pyhanko-requirements.txt`` retenue pour Linux (sans marqueur, ou marqueur admettant ``sys_platform ==
"linux"``), la roue dont l'empreinte SHA-256 est LISTÉE dans ce fichier est cherchée dans l'API JSON de PyPI (pypi.org), téléchargée
depuis files.pythonhosted.org seulement, vérifiée (taille annoncée, SHA-256) puis écrite dans DOSSIER ; ``MANIFEST-pyhanko.json`` y
récapitule fichiers, tailles et empreintes. Une empreinte absente du fichier, une roue introuvable ou modifiée : arrêt, rien de partiel
n'est laissé sous un nom définitif. Outil de construction seulement : le serveur n'en télécharge jamais rien
(``deploy/pyhanko/installer-pyhanko.py`` installe hors ligne).
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MANIFESTE = 'MANIFEST-pyhanko.json'
HOTES = ('pypi.org', 'files.pythonhosted.org')
TAILLE_MAX = 64 * 1024 * 1024


def installateur():
    spec = importlib.util.spec_from_file_location('installer_pyhanko', str(ROOT / 'deploy' / 'pyhanko' / 'installer-pyhanko.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _lire(url, limite):
    p = urllib.parse.urlsplit(url)
    if p.scheme != 'https' or p.hostname not in HOTES:
        raise SystemExit('Adresse refusée : %s' % url)
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote-construction'})
    with urllib.request.urlopen(req, timeout=120) as r:
        donnees = r.read(limite + 1)
    if len(donnees) > limite:
        raise SystemExit('Réponse trop grande : %s' % url)
    return donnees


def preparer(dossier, architectures=('x86_64', 'aarch64'), lire=_lire):
    I = installateur()
    exigences = I.pour_linux(I.lire_exigences((ROOT / 'scripts' / 'pyhanko-requirements.txt').read_text(encoding='utf-8')))
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    manifeste = {'source': 'scripts/pyhanko-requirements.txt', 'architectures': list(architectures), 'roues': {}}
    for x in exigences:
        fiche = json.loads(lire('https://pypi.org/pypi/%s/%s/json' % (x['nom'], x['version']), 8 * 1024 * 1024).decode('utf-8'))
        retenus = []
        for u in fiche.get('urls') or []:
            nom, sha = str(u.get('filename') or ''), str((u.get('digests') or {}).get('sha256') or '')
            if not nom.endswith('.whl') or sha not in x['empreintes']:
                continue
            if any(I.compatible(nom, a) for a in architectures):
                retenus.append(u)
        couvertes = {a for a in architectures for u in retenus if I.compatible(u['filename'], a)}
        if couvertes != set(architectures):
            raise SystemExit('Roue introuvable pour %s==%s (%s)' % (x['nom'], x['version'], ', '.join(sorted(set(architectures) - couvertes))))
        for u in retenus:
            nom, sha, taille = u['filename'], u['digests']['sha256'], int(u.get('size') or 0)
            cible = dossier / nom
            if cible.is_file() and hashlib.sha256(cible.read_bytes()).hexdigest() == sha:
                manifeste['roues'][nom] = {'octets': cible.stat().st_size, 'sha256': sha}
                continue
            donnees = lire(u['url'], TAILLE_MAX)
            if (taille and len(donnees) != taille) or hashlib.sha256(donnees).hexdigest() != sha:
                raise SystemExit('Roue modifiée : %s' % nom)
            tmp = cible.with_name(nom + '.part')
            tmp.write_bytes(donnees)
            tmp.replace(cible)
            manifeste['roues'][nom] = {'octets': len(donnees), 'sha256': sha}
    (dossier / MANIFESTE).write_text(json.dumps(manifeste, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return manifeste


def main(argv=None):
    p = argparse.ArgumentParser(description='Roues Linux de pyHanko pour le paquet Debian du serveur (empreintes vérifiées).')
    p.add_argument('dossier')
    p.add_argument('--architectures', default='x86_64,aarch64')
    a = p.parse_args(argv)
    m = preparer(a.dossier, tuple(x for x in a.architectures.split(',') if x))
    print('%d roues prêtes dans %s' % (len(m['roues']), a.dossier))
    return 0


if __name__ == '__main__':
    sys.exit(main())
