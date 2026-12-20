#!/usr/bin/env python3
"""5.6.127 (lots IL, MT, PF) : mesurer la vitesse réelle d'un modèle local sur un poste du cabinet, avant les décisions D1 à D4.

Accord de l'avocat du 19 décembre 2026 : mesures sur les ordinateurs du cabinet (cartes graphiques). Le script ne télécharge rien, n'installe
rien et ne lance aucun moteur : il interroge le moteur que vous avez démarré (llama-server ou Ollama), sur CE poste ou sur le réseau privé
du cabinet seulement.

  # llama-server (llama.cpp, par exemple compilé ou téléchargé avec Vulkan) déjà lancé sur ce poste, port 8080
  python scripts/mesurer-poste56127.py --llama http://127.0.0.1:8080 --nom "poste 1, 2 x RX 7600 XT, Vulkan" --sortie <dossier>

  # Ollama de ce poste, un modèle précis
  python scripts/mesurer-poste56127.py --ollama http://127.0.0.1:11434 --modele qwen4:35b-a3b --nom "poste 2" --sortie <dossier>

Options : ``--tailles 1000,8000,16000`` (jetons environ, textes juridiques fictifs), ``--repetitions 2``, ``--sortie-max 256`` (jetons
écrits), ``--cle-fichier`` (clé de llama-server lue dans un fichier, jamais sur la ligne de commande).

Le rapport (``mesure-<date>.json`` et ``.md``) contient : le matériel (processeur, mémoire vive, cartes et leur mémoire), le moteur et le
modèle annoncés par le serveur, puis pour chaque taille : jetons lus et vitesse de lecture, jetons écrits et vitesse d'écriture, durée
totale, mémoire de carte occupée après l'essai quand le système la donne. Aucun texte du cabinet, aucune adresse : seul le nom que vous
donnez au poste. Les chiffres valent pour CE poste et CE réglage, rien de plus.
"""
import argparse
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.dont_write_bytecode = True
RACINE = Path(__file__).resolve().parents[1]

PHRASES = (
    'Par acte du 3 mars 2025, la société Fictive Bâtiment a assigné M. Exemple devant le tribunal judiciaire de Ville-Fictive en paiement '
    'du solde d’un marché de travaux, soit 48 250 euros, outre les intérêts au taux légal à compter de la mise en demeure du 12 janvier 2025.',
    'Le défendeur soutient que les travaux sont affectés de désordres relevés par un constat de commissaire de justice du 2 février 2025 '
    'et invoque l’exception d’inexécution ; il sollicite à titre reconventionnel la désignation d’un expert judiciaire.',
    'Le demandeur répond que la réception a été prononcée sans réserve le 15 décembre 2024, ce qui couvre les désordres apparents, et que '
    'la demande d’expertise, tardive, ne vise qu’à retarder le paiement.',
    'Il produit le procès-verbal de réception, les situations de travaux acceptées et les échanges de courriels relatifs au planning.',
)
CARACTERES_PAR_JETON = 3.2


def texte_fictif(jetons):
    """Texte juridique fictif d'environ ``jetons`` jetons (numéroté : aucun cache ne peut le reconnaître d'un essai à l'autre)."""
    morceaux, n, i = [], 0, 0
    cible = int(jetons * CARACTERES_PAR_JETON)
    while n < cible:
        p = '%d. %s' % (i + 1, PHRASES[i % len(PHRASES)])
        morceaux.append(p)
        n += len(p) + 1
        i += 1
    return '\n'.join(morceaux)


def verifier_adresse(url):
    """Moteur de CE poste ou du réseau privé du cabinet seulement (adresse IP littérale ou « localhost »)."""
    p = urllib.parse.urlparse(url)
    if p.scheme not in ('http', 'https') or not p.hostname:
        raise SystemExit('ARRÊT : adresse invalide')
    if p.hostname == 'localhost':
        return url.rstrip('/')
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        raise SystemExit('ARRÊT : donnez une adresse IP (ce poste ou réseau privé du cabinet), pas un nom') from None
    if not (ip.is_loopback or ip.is_private):
        raise SystemExit('ARRÊT : seul un moteur de ce poste ou du réseau privé du cabinet est mesuré')
    return url.rstrip('/')


def _appel(url, corps=None, cle='', delai=900):
    donnees = json.dumps(corps).encode('utf-8') if corps is not None else None
    req = urllib.request.Request(url, data=donnees, headers={'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + cle} if cle else {})})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # jamais de mandataire : le moteur est local
    with opener.open(req, timeout=delai) as r:
        return json.loads(r.read().decode('utf-8'))


def materiel():
    out = {'systeme': platform.system(), 'version_systeme': platform.release(), 'processeur': platform.processor() or platform.machine()}
    try:
        sys.path.insert(0, str(RACINE))
        from agent.ia_locale56108 import Sonde
        s = Sonde()
        out.update(memoire_vive_go=s.memoire_vive_go(), coeurs=s.coeurs(), cartes=s.cartes())
    except Exception as ex:   # noqa: BLE001 — le relevé du matériel n'empêche jamais la mesure
        out['releve_materiel'] = 'indisponible (%s)' % type(ex).__name__
    return out


def _commande(argv, delai=10):
    try:
        r = subprocess.run(argv, capture_output=True, text=True, timeout=delai, check=False)
        return r.stdout if r.returncode == 0 else ''
    except (OSError, subprocess.SubprocessError):
        return ''


def memoire_carte_occupee(port=None):
    """Mémoire de carte occupée (Go) par carte, quand le système la donne ; [] sinon. Sous Windows : celle du seul moteur mesuré
    (processus qui écoute sur ``port`` pour llama-server, processus d'Ollama sinon), jamais celle des autres programmes."""
    texte = _commande(['nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits'])
    if texte:
        return [round(float(x) / 1024, 2) for x in texte.split() if x.replace('.', '', 1).isdigit()]
    texte = _commande(['rocm-smi', '--showmeminfo', 'vram', '--csv'])
    if texte:
        lignes = [x.split(',') for x in texte.splitlines() if x.strip()]
        col = next((i for i, x in enumerate(lignes[0]) if 'used' in x.lower()), None) if lignes else None
        if col is not None:
            return [round(int(v[col]) / 1024 ** 3, 2) for v in lignes[1:] if len(v) > col and v[col].strip().isdigit()]
    if platform.system() == 'Windows':
        # mémoire de carte des seuls moteurs (llama-server, Ollama) : le compteur de toute la carte compte aussi le reste du système
        texte = _commande(['powershell', '-NoProfile', '-Command',
                           ("$ids = (Get-NetTCPConnection -State Listen -LocalPort %d).OwningProcess; " % int(port) if port else
                            "$ids = (Get-Process ollama, ollama_llama_server -ErrorAction SilentlyContinue).Id; ") +
                           "(Get-Counter '\\GPU Process Memory(*)\\Dedicated Usage').CounterSamples | "
                           "Where-Object { $i = $_.InstanceName; $ids | Where-Object { $i -like ('pid_' + $_ + '_*') } } | "
                           "ForEach-Object { $_.CookedValue }"], 30)
        valeurs = [float(x.replace(',', '.')) for x in texte.split() if x.replace(',', '.').replace('.', '', 1).isdigit()]
        return [round(v / 1024 ** 3, 2) for v in valeurs if v > 0]
    return []


def mesurer_llama(base, cle, taille, sortie_max):
    corps = {'messages': [{'role': 'user', 'content': 'Résume en cinq points numérotés ce litige fictif :\n\n' + texte_fictif(taille)}],
             'max_tokens': sortie_max, 'temperature': 0, 'stream': False, 'cache_prompt': False}
    t0 = time.perf_counter()
    r = _appel(base + '/v1/chat/completions', corps, cle)
    duree = time.perf_counter() - t0
    t = r.get('timings') or {}
    u = r.get('usage') or {}
    return {'jetons_lus': t.get('prompt_n') or u.get('prompt_tokens'), 'lecture_jetons_s': t.get('prompt_per_second'),
            'jetons_ecrits': t.get('predicted_n') or u.get('completion_tokens'), 'ecriture_jetons_s': t.get('predicted_per_second'),
            'duree_s': round(duree, 2)}


def est_ce_poste(base):
    hote = urllib.parse.urlparse(base).hostname
    return hote == 'localhost' or ipaddress.ip_address(hote).is_loopback


def charge_ollama(base, modele):
    """Part du modèle chargée sur les cartes, d'après Ollama (``/api/ps``) : vaut aussi pour un poste du réseau du cabinet."""
    try:
        for m in _appel(base + '/api/ps', None, '', 30).get('models') or []:
            if m.get('name') == modele or m.get('model') == modele:
                taille, vram = m.get('size') or 0, m.get('size_vram') or 0
                return {'modele_go': round(taille / 1e9, 1), 'sur_cartes_go': round(vram / 1e9, 1),
                        'part_sur_cartes': round(100 * vram / taille) if taille else None, 'contexte': m.get('context_length')}
    except (urllib.error.URLError, OSError, ValueError):
        pass
    return {}


def mesurer_ollama(base, modele, taille, sortie_max):
    corps = {'model': modele, 'stream': False, 'messages': [{'role': 'user', 'content': 'Résume en cinq points numérotés ce litige fictif :\n\n'
                                                               + texte_fictif(taille)}],
             'options': {'temperature': 0, 'num_predict': sortie_max, 'num_ctx': max(4096, int(taille * 1.3) + sortie_max)}}
    t0 = time.perf_counter()
    r = _appel(base + '/api/chat', corps)
    duree = time.perf_counter() - t0
    par_s = lambda n, ns: round(n / (ns / 1e9), 2) if n and ns else None
    return {'jetons_lus': r.get('prompt_eval_count'), 'lecture_jetons_s': par_s(r.get('prompt_eval_count'), r.get('prompt_eval_duration')),
            'jetons_ecrits': r.get('eval_count'), 'ecriture_jetons_s': par_s(r.get('eval_count'), r.get('eval_duration')), 'duree_s': round(duree, 2)}


def moteur_llama(base, cle):
    info = {'moteur': 'llama-server'}
    for chemin in ('/props', '/v1/models'):
        try:
            r = _appel(base + chemin, None, cle, 30)
        except (urllib.error.URLError, OSError, ValueError):
            continue
        if chemin == '/props':
            info.update(contexte=(r.get('default_generation_settings') or {}).get('n_ctx'), version=r.get('build_info'),
                        modele=Path(str(r.get('model_path') or '')).name or None)
        else:
            info.setdefault('modele', ((r.get('data') or [{}])[0]).get('id'))
    return info


def tableau_md(rapport):
    m = rapport['materiel']
    if m.get('releve_materiel'):
        m = dict(m, memoire_vive_go='—', coeurs='—')
    cartes = ', '.join('%s (%s Go)' % (c.get('nom'), c.get('vram_go')) for c in m.get('cartes') or []) or 'aucune relevée'
    lignes = ['# Mesure — %s' % rapport['poste'], '', 'Le %s. Matériel : %s Go de mémoire vive, %s cœurs ; cartes : %s.' % (
        rapport['date'][:16].replace('T', ' à '), m.get('memoire_vive_go'), m.get('coeurs'), cartes),
        'Moteur : %s ; modèle : %s ; contexte : %s.' % (rapport['moteur'].get('moteur'), rapport['moteur'].get('modele'), rapport['moteur'].get('contexte')), '',
        '| Taille demandée | Jetons lus | Lecture (jetons/s) | Jetons écrits | Écriture (jetons/s) | Durée (s) | Mémoire de carte occupée (Go) | Modèle sur les cartes |',
        '|---|---|---|---|---|---|---|---|']
    for e in rapport['essais']:
        if e.get('erreur'):
            lignes.append('| %s | — | — | — | — | — | — | %s |' % (e['taille'], e['erreur']))
        else:
            c = e.get('charge') or {}
            part = '%s %% (%s Go sur %s)' % (c['part_sur_cartes'], c['sur_cartes_go'], c['modele_go']) if c.get('part_sur_cartes') is not None else '—'
            lignes.append('| %s | %s | %s | %s | %s | %s | %s | %s |' % (e['taille'], e['jetons_lus'], e['lecture_jetons_s'], e['jetons_ecrits'],
                                                                        e['ecriture_jetons_s'], e['duree_s'],
                                                                        ' + '.join(str(x) for x in e.get('carte_go') or []) or '—', part))
    lignes += ['', 'Chiffres de CE poste et de CE réglage ; aucun texte du cabinet n’a été utilisé.']
    return '\n'.join(lignes) + '\n'


def principal(argv=None):
    a = argparse.ArgumentParser(description='Mesure de la vitesse d’un modèle local sur un poste du cabinet (lots IL, MT, PF).')
    g = a.add_mutually_exclusive_group(required=True)
    g.add_argument('--llama', help='adresse de llama-server (ce poste ou réseau privé du cabinet)')
    g.add_argument('--ollama', help='adresse d’Ollama (ce poste ou réseau privé du cabinet)')
    a.add_argument('--modele', default='', help='nom du modèle (Ollama)')
    a.add_argument('--nom', required=True, help='nom libre du poste, par exemple « poste 1, Vulkan, 8 Go simulés »')
    a.add_argument('--sortie', required=True)
    a.add_argument('--tailles', default='1000,8000,16000')
    a.add_argument('--repetitions', type=int, default=2)
    a.add_argument('--sortie-max', type=int, default=256)
    a.add_argument('--cle-fichier', default='')
    o = a.parse_args(argv)
    if o.ollama and not o.modele:
        a.error('--modele est requis avec --ollama')
    tailles = [int(x) for x in o.tailles.split(',') if x.strip().isdigit()]
    cle = Path(o.cle_fichier).read_text(encoding='utf-8').strip() if o.cle_fichier else ''
    base = verifier_adresse(o.llama or o.ollama)
    local = est_ce_poste(base)
    rapport = {'poste': o.nom[:120], 'date': datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds'),
               'materiel': materiel() if local else {'releve_materiel': 'poste du réseau du cabinet : matériel non relevé (décrit dans le nom)'},
               'moteur': moteur_llama(base, cle) if o.llama else {'moteur': 'ollama', 'modele': o.modele}, 'essais': []}
    for taille in tailles:
        for rep in range(max(1, o.repetitions)):
            print('Taille %d, essai %d…' % (taille, rep + 1), flush=True)
            try:
                r = mesurer_llama(base, cle, taille, o.sortie_max) if o.llama else mesurer_ollama(base, o.modele, taille, o.sortie_max)
                r['carte_go'] = memoire_carte_occupee(urllib.parse.urlparse(base).port if o.llama else None) if local else []
                if o.ollama:
                    r['charge'] = charge_ollama(base, o.modele)
            except urllib.error.HTTPError as ex:
                r = {'erreur': 'refus du moteur (%s) : contexte trop petit ?' % ex.code}
            except (urllib.error.URLError, OSError, ValueError) as ex:
                r = {'erreur': 'moteur injoignable ou réponse illisible (%s)' % type(ex).__name__}
            rapport['essais'].append(dict(r, taille=taille, essai=rep + 1))
    dossier = Path(o.sortie)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = 'mesure-' + datetime.now().strftime('%Y%m%d-%H%M%S')
    (dossier / (nom + '.json')).write_text(json.dumps(rapport, ensure_ascii=False, indent=2), encoding='utf-8')
    (dossier / (nom + '.md')).write_text(tableau_md(rapport), encoding='utf-8')
    print(tableau_md(rapport))
    print('Rapport : %s' % (dossier / (nom + '.md')))
    return rapport


if __name__ == '__main__':
    principal()
