#!/usr/bin/env python3
"""5.6.120 (lot PV4) : banc de missions hors du service, avec un modèle local identifié.

Même jeu de cas fictifs réservés à l'évaluation et mêmes contrôles par le code que le bouton « Lancer le banc de missions » de la page
« Banc d'essai et état des fonctions » (``agent.banc_missions56120``). Sans ``--modele``, seules les étapes déterministes sont exécutées et
les étapes IA sont signalées « non évaluées ». Avec ``--modele``, l'étape IA de chaque cas est demandée au moteur local de cette machine
(adresse de bouclage ou du réseau du cabinet seulement, ``local_only``) : Ollama (``/api/chat``) ou moteur compatible OpenAI
(``/v1/chat/completions``, clé lue dans un fichier, jamais sur la ligne de commande). Aucun service extérieur n'est contacté.

Avec ``--etat <dossier d'état>`` (et ``--config`` de l'installation), le lot est enregistré dans la base du cabinet : il apparaît sur la page
du banc, où l'avocat saisit ses minutes de correction. Sinon, le rapport est seulement écrit (``--sortie``).

Exemples :
    python scripts/banc-missions56120.py --sortie banc.json
    python scripts/banc-missions56120.py --moteur ollama --modele qwen3:8b --missions devis_lettre,conclusions --sortie banc.json
    python scripts/banc-missions56120.py --moteur moteur_local --adresse http://127.0.0.1:8080 --modele Qwen3.5-9B --cle-fichier cle.txt --config config.json
"""
import argparse
import json
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent import banc_missions56120 as B   # noqa: E402
from agent.common import HTTP, Stop   # noqa: E402


def transport_ollama(adresse, modele, fenetre=8192):
    http = HTTP(adresse, local_only=True, timeout=300)

    def appeler(messages):
        d = http.json('POST', '/api/chat', {'model': modele, 'messages': messages, 'stream': False, 'think': False, 'keep_alive': '5m',
                                            'options': {'temperature': 0, 'num_predict': 1500, 'num_ctx': int(fenetre)}})
        if d.get('done_reason') == 'length':
            raise Stop('generation_ia_incomplete')
        return str((d.get('message') or {}).get('content') or '')
    return appeler


def transport_openai(adresse, modele, cle=''):
    http = HTTP(adresse, local_only=True, timeout=300)
    if cle:
        http.headers['Authorization'] = 'Bearer ' + cle

    def appeler(messages):
        d = http.json('POST', '/v1/chat/completions', {'model': modele, 'messages': messages, 'stream': False, 'max_tokens': 1500, 'temperature': 0,
                                                       'enable_tools': False})
        choix = (d.get('choices') or [{}])[0]
        if choix.get('finish_reason') in ('length', 'max_tokens'):
            raise Stop('generation_ia_incomplete')
        return str((choix.get('message') or {}).get('content') or '')
    return appeler


def resume(passages):
    lignes = []
    for p in passages:
        echecs = [c['libelle'] for c in p['controles'] if c['resultat'] == 'echec']
        non = [c['libelle'] for c in p['controles'] if c['resultat'] == 'non_evalue']
        lignes.append('%-6s %-34s %-32s%s%s' % (p['cas'], B.MISSIONS[p['mission']], B.STATUTS_PASSAGE[p['statut']],
                                              (' · échecs : ' + ', '.join(echecs)) if echecs else '', (' · non évalués : ' + ', '.join(non)) if non else ''))
    return '\n'.join(lignes)


def main(argv=None):
    a = argparse.ArgumentParser(description='Banc de missions (cas fictifs réservés à l’évaluation, contrôles par le code).')
    a.add_argument('--moteur', choices=('ollama', 'moteur_local'), default='ollama')
    a.add_argument('--adresse', default='')
    a.add_argument('--modele', default='')
    a.add_argument('--cle-fichier', default='')
    a.add_argument('--missions', default='')
    a.add_argument('--config', default='', help='configuration de l’installation (pour enregistrer le lot dans la base du cabinet)')
    a.add_argument('--sortie', default='')
    args = a.parse_args(argv)
    missions = [m for m in args.missions.split(',') if m] or list(B.MISSIONS)
    for m in missions:
        if m not in B.MISSIONS:
            print('Mission inconnue : %s (choix : %s)' % (m, ', '.join(B.MISSIONS)), file=sys.stderr)
            return 2
    appeler = None
    if args.modele:
        if args.moteur == 'ollama':
            appeler = transport_ollama(args.adresse or 'http://127.0.0.1:11434', args.modele)
        else:
            cle = Path(args.cle_fichier).read_text(encoding='utf-8').strip() if args.cle_fichier else ''
            appeler = transport_openai(args.adresse or 'http://127.0.0.1:8080', args.modele, cle)
    modele = ('%s:%s' % (args.moteur, args.modele)) if args.modele else ''
    if args.config:
        from agent.desk import Desk
        cfg = json.loads(Path(args.config).read_text(encoding='utf-8'))
        desk = Desk(cfg)
        try:
            if appeler is not None and desk.settings('missions567:pause', False):
                print('IA en pause dans ce cabinet : seules les étapes déterministes sont exécutées.', file=sys.stderr)
                appeler, modele = None, ''
            out = B.executer(desk, 'banc-missions56120', 'administrateur', {'cle': uuid.uuid4().hex, 'missions': missions, 'modele': modele}, appeler=appeler)
            passages = out['passages']
        finally:
            desk.db.close()
    else:
        motif = '' if appeler else 'Aucun modèle désigné pour ce passage : étape non évaluée (étapes déterministes seulement).'
        passages = [B.passer(c, appeler, motif) for c in B.CAS if c['mission'] in missions]
    print(resume(passages))
    if args.sortie:
        Path(args.sortie).write_text(json.dumps({'modele': modele, 'jeu': B.empreinte_jeu(), 'passages': passages}, ensure_ascii=False, indent=1), encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
