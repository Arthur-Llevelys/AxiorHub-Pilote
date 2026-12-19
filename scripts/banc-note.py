"""5.6.126 (lot BQ) : banc noté sur les cas de référence (``resources/banc56126/cas.json``).

Usage :
    python scripts/banc-note.py [--modele reference|ollama:<nom>] [--reference scripts/banc-note-reference.json] [--ecrire-reference]
                                [--sortie resultat.json]

- ``reference`` (défaut) : modèle d'essai qui rend la réponse de référence de chaque cas (contrôle de la grille, sans réseau) ;
- ``ollama:<nom>`` : modèle local du cabinet (adresse ``OLLAMA_URL``, défaut ``http://127.0.0.1:11434``) ; aucun fournisseur d'API ici.
Sort en erreur (code 1) si la note recule par rapport à la référence enregistrée pour le même modèle.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import urllib.request

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE))
from agent import __version__, banc_note56126 as B   # noqa: E402


class Ollama:
    def __init__(self, nom, url):
        self.nom, self.url = nom, url.rstrip('/')
        self.cfg = {'provider_type': 'ollama', 'model': nom}

    def complete(self, messages, temperature=0, max_tokens=2500):
        corps = json.dumps({'model': self.nom, 'messages': messages, 'stream': False, 'options': {'temperature': temperature, 'num_predict': max_tokens}}).encode()
        req = urllib.request.Request(self.url + '/api/chat', data=corps, headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=900) as r:
            return json.loads(r.read().decode('utf-8'))['message']['content']


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('--modele', default='reference')
    a.add_argument('--reference', default=str(RACINE / 'scripts' / 'banc-note-reference.json'))
    a.add_argument('--ecrire-reference', action='store_true')
    a.add_argument('--sortie', default='')
    o = a.parse_args()
    if o.modele == 'reference':
        modele, nom = B.ModeleReference(), 'reference-du-jeu'
    elif o.modele.startswith('ollama:'):
        nom = o.modele.split(':', 1)[1]
        modele = Ollama(nom, os.environ.get('OLLAMA_URL', 'http://127.0.0.1:11434'))
    else:
        sys.exit('modèle inconnu : reference ou ollama:<nom>')
    resultat = B.executer(modele, nom, __version__)
    if o.sortie:
        Path(o.sortie).write_text(json.dumps(resultat, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    ref_chemin = Path(o.reference)
    references = json.loads(ref_chemin.read_text(encoding='utf-8')) if ref_chemin.is_file() else {}
    if o.ecrire_reference:
        references[nom] = resultat
        ref_chemin.write_text(json.dumps(references, ensure_ascii=False, indent=1) + '\n', encoding='utf-8', newline='\n')
    ecart = B.comparer(resultat, references.get(nom))
    for c in resultat['cas']:
        print('%-50s %5.2f / 20%s' % (c['titre'][:50], c['note'], ('  manques : ' + ', '.join(c['manques'])) if c['manques'] else ''))
    print('Moyenne : %.2f / 20 (%s, version %s)' % (resultat['moyenne'], nom, __version__))
    if ecart['recul']:
        print('RECUL : ' + ' '.join(ecart['motifs']))
        sys.exit(1)
