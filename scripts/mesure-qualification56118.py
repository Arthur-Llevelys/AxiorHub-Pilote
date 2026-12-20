#!/usr/bin/env python3
"""5.6.118 (lot J1) : outil de mesure de la qualification des petits modèles par tâche, hors du service.

Même moteur de mesure (``agent.qualification56118.mesurer``), même jeu de cinquante cas fictifs (``agent/cas56118/cas.json``) et mêmes
schémas fermés que le bouton « Mesurer sur les cinquante cas » de Paramètres › IA (réservé à l'administrateur, travail de fond). Le
modèle est appelé directement sur le moteur local de cette machine (adresse de bouclage ou du réseau du cabinet seulement) :
- Ollama : ``POST /api/chat`` avec ``format`` (schéma JSON), température 0, ``num_ctx`` = fenêtre indiquée ;
- moteur compatible OpenAI (llama-server, Unsloth Studio) : ``POST /v1/chat/completions`` avec ``response_format: json_schema``,
  clé lue dans un fichier (jamais sur la ligne de commande), ``enable_tools: false`` (aucun outil intégré).

Une seule reprise bornée sur erreur de format, puis question ou projet partiel ; les actes longs sont rédigés section par section.
Aucun chiffre n'est annoncé par AxiorHub : les nombres affichés sont ceux de CETTE mesure, sur CETTE machine.

Exemples :
    python scripts/mesure-qualification56118.py --moteur ollama --modele qwen3:8b --sortie rapport.json
    python scripts/mesure-qualification56118.py --moteur moteur_local --adresse http://127.0.0.1:8888 --modele Qwen3.5-9B-Q4_K_M --cle-fichier cle.txt
    python scripts/mesure-qualification56118.py --moteur ollama --modele qwen3:8b --taches classification,extraction
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent import qualification56118 as Q   # noqa: E402
from agent.common import HTTP, Stop   # noqa: E402


def transport_ollama(adresse, modele, fenetre):
    http = HTTP(adresse, local_only=True, timeout=300)

    def appeler(messages, schema, sortie):
        req = {'model': modele, 'messages': messages, 'stream': False, 'format': schema, 'think': False, 'keep_alive': '5m',
               'options': {'temperature': 0, 'num_predict': int(sortie), 'num_ctx': int(fenetre)}}
        d = http.json('POST', '/api/chat', req)
        if d.get('done_reason') == 'length':
            raise Stop('generation_ia_incomplete')
        return str((d.get('message') or {}).get('content') or '')
    return appeler


def transport_openai(adresse, modele, cle=''):
    http = HTTP(adresse, local_only=True, timeout=300)
    if cle:
        http.headers['Authorization'] = 'Bearer ' + cle

    def appeler(messages, schema, sortie):
        req = {'model': modele, 'messages': messages, 'stream': False, 'max_tokens': int(sortie), 'temperature': 0, 'enable_tools': False,
               'response_format': {'type': 'json_schema', 'json_schema': {'name': 'axiorhub_qualification', 'schema': schema}}}
        d = http.json('POST', '/v1/chat/completions', req)
        choix = (d.get('choices') or [{}])[0]
        if choix.get('finish_reason') in ('length', 'max_tokens'):
            from agent.consignes56127 import boucle    # 5.6.127 : comme le produit, une reprise avec pénalité de répétition après une boucle
            if boucle((choix.get('message') or {}).get('content')):
                d = http.json('POST', '/v1/chat/completions', dict(req, repeat_penalty=1.15, repeat_last_n=64))
                choix = (d.get('choices') or [{}])[0]
        if choix.get('finish_reason') in ('length', 'max_tokens'):
            raise Stop('generation_ia_incomplete')
        texte = str((choix.get('message') or {}).get('content') or '')
        from agent.consignes56127 import avec_rappel_ecriture, ecriture_etrangere, retirer_ecriture_etrangere
        if ecriture_etrangere(texte, messages):        # 5.6.127 : comme le produit, une reprise avec un rappel, puis caractères retirés
            ECRITURES.append(texte[:200])
            d = http.json('POST', '/v1/chat/completions', dict(req, messages=avec_rappel_ecriture(messages)))
            choix = (d.get('choices') or [{}])[0]
            if choix.get('finish_reason') not in ('length', 'max_tokens'):
                texte = str((choix.get('message') or {}).get('content') or '') or texte
            texte = retirer_ecriture_etrangere(texte, messages)
        return texte
    return appeler


ECRITURES = []     # réponses où une écriture étrangère a été repérée (compte rendu de la mesure)


def selection(jeu, taches=None, categories=None):
    cas = jeu['cas']
    if taches:
        cas = [c for c in cas if c['tache'] in taches]
    if categories:
        cas = [c for c in cas if c['categorie'] in categories]
    return cas


def resume(mesure):
    lignes = []
    for t, d in mesure['taches'].items():
        lignes.append('%-15s %2d / %2d justes · %d reprise(s) · %d question(s) · %d partiel(s) · %d piège(s) suivi(s) · contexte ≈ %d jetons · %s' % (
            Q.TACHES[t], d['justes'], d['cas'], d['reprises'], d['questions'], d['partiels'], d['pieges_suivis'], d['jetons_max_testes'],
            'testé' if d['etat'] == 'teste' else 'insuffisant'))
    for x in mesure['limites']:
        lignes.append('Limite : ' + x)
    return '\n'.join(lignes)


def main(argv=None, appeler=None):
    a = argparse.ArgumentParser(description='Qualification des petits modèles par tâche (jeu de cinquante cas fictifs).')
    a.add_argument('--moteur', choices=tuple(Q.MOTEURS), default='ollama')
    a.add_argument('--adresse', default='')
    a.add_argument('--modele', required=True)
    a.add_argument('--cle-fichier', default='', help='fichier contenant la clé du moteur compatible OpenAI (jamais la clé elle-même)')
    a.add_argument('--fenetre', type=int, default=8192, help='fenêtre de contexte réglée (jetons)')
    a.add_argument('--taches', default='', help='liste séparée par des virgules : ' + ','.join(Q.TACHES))
    a.add_argument('--categories', default='', help='liste séparée par des virgules : ' + ','.join(Q.CATEGORIES_JEU))
    a.add_argument('--jeu', default='', help='autre jeu de cas au même format (par défaut : agent/cas56118/cas.json)')
    a.add_argument('--sortie', default='', help='rapport JSON (profil et résultats par cas)')
    o = a.parse_args(argv)
    if not Q.MODELE_RX.match(o.modele):
        print('Nom de modèle invalide.', file=sys.stderr)
        return 2
    taches = [x for x in o.taches.split(',') if x]
    categories = [x for x in o.categories.split(',') if x]
    if any(x not in Q.TACHES for x in taches) or any(x not in Q.CATEGORIES_JEU for x in categories):
        print('Tâche ou catégorie inconnue.', file=sys.stderr)
        return 2
    jeu = Q.charger_jeu(o.jeu or None)
    cas = selection(jeu, taches, categories)
    if appeler is None:
        if o.moteur == 'ollama':
            appeler = transport_ollama(o.adresse or 'http://127.0.0.1:11434', o.modele, o.fenetre)
        else:
            cle = Path(o.cle_fichier).read_text(encoding='utf-8').strip() if o.cle_fichier else ''
            appeler = transport_openai(o.adresse or 'http://127.0.0.1:8888', o.modele, cle)
    print('Mesure de %s (%s) sur %d cas fictifs, un après l’autre…' % (o.modele, Q.MOTEURS[o.moteur], len(cas)))

    def progres(i, n):
        print('  %d / %d' % (i, n), end='\r', flush=True)
    try:
        mesure = Q.mesurer(cas, appeler, o.fenetre, '', progres=progres, modele=o.modele)
    except Stop as ex:
        print('\nMesure interrompue : %s' % ex, file=sys.stderr)
        return 1
    print()
    print(resume(mesure))
    if ECRITURES:
        print('Écriture étrangère repérée et reprise : %d réponse(s).' % len(ECRITURES))
    if o.sortie:
        profil = {'modele': o.modele, 'moteur': o.moteur, 'moteur_libelle': Q.MOTEURS[o.moteur], 'machine': Q._machine(), 'fenetre': o.fenetre,
                  'contexte_teste': max([t['jetons_max_testes'] for t in mesure['taches'].values()] or [0]), 'taches': mesure['taches'],
                  'limites': mesure['limites'], 'le': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'seuil': Q.SEUIL,
                  'jeu': {'version': jeu['version'], 'empreinte': jeu['empreinte'], 'nombre': len(cas)},
                  'ecritures_etrangeres': ECRITURES}
        Path(o.sortie).write_text(json.dumps({'profil': profil, 'cas': mesure['cas']}, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
        print('Rapport : %s' % o.sortie)
    return 0


if __name__ == '__main__':
    sys.exit(main())
