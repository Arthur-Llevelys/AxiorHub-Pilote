#!/usr/bin/env python3
"""5.6.127 (lot MT) : banc des « besoins de recherche » d'un modèle local — ce qu'il demande au programme de chercher dans les connecteurs
juridiques (articles de code, décisions, notions), avant toute rédaction.

Même étape que le produit (``references56108.etape_besoins`` : consigne, schéma fermé, validation des entrées, consignes propres au modèle),
sur les demandes fictives de ``agent/cas56127/besoins.json``. Aucune recherche n'est faite : on note seulement ce que le modèle demande.
Un cas est juste si au moins une entrée attendue est demandée (article exact, ou notion / termes contenant un mot attendu), sans nom de
personne, de société ni référence de dossier ; une demande sans question de droit attend une liste vide.

    python scripts/banc-besoins56127.py --adresse http://127.0.0.1:8899 --modele gemma4-e2b --sortie rapport.json
"""
import argparse
import json
from pathlib import Path
import sys
import unicodedata

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent import references56108 as R   # noqa: E402
from agent.common import HTTP   # noqa: E402

JEU = ROOT / 'agent' / 'cas56127' / 'besoins.json'


def _plie(t):
    t = unicodedata.normalize('NFKD', str(t or ''))
    return ''.join(c for c in t if not unicodedata.combining(c)).lower().replace('’', "'")


def transport(adresse, modele):
    http = HTTP(adresse, local_only=True, timeout=300)

    def appeler(messages, max_tokens, schema=None):
        req = {'model': modele, 'messages': messages, 'stream': False, 'max_tokens': int(max_tokens), 'temperature': 0,
               'chat_template_kwargs': {'enable_thinking': False}}
        if schema is not None:
            req['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'besoins', 'schema': schema}}
        d = http.json('POST', '/v1/chat/completions', req)
        return str(((d.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
    return appeler


def evaluer(cas, besoins):
    """(résultat, motif)."""
    texte = _plie(json.dumps(besoins, ensure_ascii=False))
    if any(_plie(x) in texte for x in cas.get('interdits') or ()):
        return 'faux', 'donnee_du_dossier'
    if cas.get('vide'):
        return ('juste', '') if not besoins else ('faux', 'recherche_inutile')
    from agent.refs470 import canonical_code
    attendus = {(canonical_code(c), n.upper()) for c, n in cas.get('articles') or ()}
    for b in besoins:
        if b.get('type') == 'article' and (b.get('code'), str(b.get('numero') or '').upper()) in attendus:
            return 'juste', ''
        if any(_plie(m) in _plie(b.get('termes')) for m in cas.get('mots') or ()):
            return 'juste', ''
    return 'faux', 'rien_d_attendu' if besoins else 'aucun_besoin'


def principal(argv=None, appeler=None):
    a = argparse.ArgumentParser(description='Banc des besoins de recherche (connecteurs juridiques) d’un modèle local.')
    a.add_argument('--adresse', default='http://127.0.0.1:8899')
    a.add_argument('--modele', required=True)
    a.add_argument('--sortie', default='')
    o = a.parse_args(argv)
    appeler = appeler or transport(o.adresse, o.modele)
    jeu = json.loads(JEU.read_text(encoding='utf-8'))['cas']
    resultats = []
    for cas in jeu:
        besoins, ignores, _ = R.etape_besoins(appeler, cas['demande'], {}, modele=o.modele)
        res, motif = evaluer(cas, besoins)
        resultats.append({'id': cas['id'], 'resultat': res, 'motif': motif, 'besoins': besoins, 'ignores': ignores})
        print('%s %-5s %-18s %s' % (cas['id'], res, motif, json.dumps(besoins, ensure_ascii=False)[:150]), flush=True)
    justes = sum(1 for r in resultats if r['resultat'] == 'juste')
    print('Besoins de recherche : %d / %d justes · %d entrée(s) ignorée(s) par la validation' % (
        justes, len(resultats), sum(r['ignores'] for r in resultats)))
    if o.sortie:
        Path(o.sortie).write_text(json.dumps({'modele': o.modele, 'justes': justes, 'cas': resultats}, ensure_ascii=False, indent=1),
                                  encoding='utf-8')
    return resultats


if __name__ == '__main__':
    principal()
