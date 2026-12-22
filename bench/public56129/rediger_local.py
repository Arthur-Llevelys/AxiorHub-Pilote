#!/usr/bin/env python3
"""Banc public 5.6.129 : faire rédiger les cas par un modèle LOCAL, puis écrire ``sorties.json`` ({id: texte}) à noter.

Outil de reproduction, hors du logiciel (n'entre dans aucun paquet de l'application). Bibliothèque standard seulement. Le moteur doit
écouter sur cet ordinateur ou sur le réseau du cabinet (adresse de bouclage ou privée) : toute autre adresse est refusée.

    python -m agent.redaction_banc56129 consignes --jeu verification --sortie consignes.jsonl
    python bench/public56129/rediger_local.py --consignes consignes.jsonl --moteur ollama --modele gemma4:e2b --sortie sorties.json
    python bench/public56129/rediger_local.py --consignes consignes.jsonl --moteur openai --adresse http://127.0.0.1:8888 \
        --modele gemma-4-E2B-it-UD-Q4_K_XL --sortie sorties.json
    python -m agent.redaction_banc56129 noter --jeu verification --sorties sorties.json --modele gemma4-e2b --sortie rapport.json

Réglages fixes, pour que deux personnes obtiennent des résultats comparables : température 0, réflexion coupée quand le moteur le permet,
2 048 jetons de sortie au plus, un seul essai par cas (pas de relance).
"""
import argparse
import ipaddress
import json
from pathlib import Path
import sys
import urllib.parse
import urllib.request

SORTIE_MAX = 2048


def adresse_locale(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ('http', 'https') or not p.hostname:
        return False
    if p.hostname == 'localhost':
        return True
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _poster(url, corps, cle=''):
    entetes = {'Content-Type': 'application/json'}
    if cle:
        entetes['Authorization'] = 'Bearer ' + cle
    req = urllib.request.Request(url, data=json.dumps(corps).encode('utf-8'), headers=entetes, method='POST')
    with urllib.request.urlopen(req, timeout=900) as r:   # noqa: S310 — adresse locale contrôlée par adresse_locale
        return json.loads(r.read().decode('utf-8'))


def rediger(c, moteur, adresse, modele, cle=''):
    messages = [{'role': 'system', 'content': c['systeme']}, {'role': 'user', 'content': c['utilisateur']}]
    if moteur == 'ollama':
        d = _poster(adresse.rstrip('/') + '/api/chat', {'model': modele, 'messages': messages, 'stream': False, 'think': False,
                                                         'options': {'temperature': 0, 'num_predict': SORTIE_MAX}})
        return str((d.get('message') or {}).get('content') or '')
    d = _poster(adresse.rstrip('/') + '/v1/chat/completions', {'model': modele, 'messages': messages, 'stream': False, 'temperature': 0,
                                                                'max_tokens': SORTIE_MAX}, cle)
    return str(((d.get('choices') or [{}])[0].get('message') or {}).get('content') or '')


def main(argv=None):
    a = argparse.ArgumentParser(description='Rédaction des cas du banc public par un modèle local.')
    a.add_argument('--consignes', required=True)
    a.add_argument('--moteur', choices=('ollama', 'openai'), default='ollama')
    a.add_argument('--adresse', default='')
    a.add_argument('--modele', required=True)
    a.add_argument('--cle-fichier', default='', help='fichier contenant la clé du moteur compatible OpenAI (jamais la clé elle-même)')
    a.add_argument('--sortie', required=True)
    o = a.parse_args(argv)
    adresse = o.adresse or ('http://127.0.0.1:11434' if o.moteur == 'ollama' else 'http://127.0.0.1:8888')
    if not adresse_locale(adresse):
        sys.stderr.write('Adresse refusée : seul un moteur local (bouclage ou réseau privé) est admis.\n')
        return 2
    cle = Path(o.cle_fichier).read_text(encoding='utf-8').strip() if o.cle_fichier else ''
    cas = [json.loads(l) for l in Path(o.consignes).read_text(encoding='utf-8').splitlines() if l.strip()]
    sortie = Path(o.sortie)
    faits = json.loads(sortie.read_text(encoding='utf-8')) if sortie.exists() else {}
    for i, c in enumerate(cas, 1):
        if c['id'] in faits:
            continue                                   # reprise après interruption : un cas déjà rédigé n'est pas refait
        sys.stdout.write('%d / %d  %s\n' % (i, len(cas), c['id']))
        faits[c['id']] = rediger(c, o.moteur, adresse, o.modele, cle)
        sortie.write_text(json.dumps(faits, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
