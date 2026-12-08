#!/usr/bin/env python3
"""5.6.119 (lot F, F6) : entraînement simplifié d'Unsloth Studio — partie ROOT, chargée par ``configure-moteur-serveur.py`` pour les actions
d'entraînement de sa liste fermée (``activer_entrainement``, ``entrainer``, ``entrainement_pause``, ``entrainement_reprendre``,
``entrainement_annuler``, ``adopter``, ``revenir_modele``), validées par le lanceur avant d'arriver ici. Copié à côté du lanceur, hors du
dossier du code, avec les mêmes droits (root, 0755).

Garanties :
- **Capacité mesurée, jamais supposée** (``capacite``) : par carte, « Entraînement possible » (NVIDIA avec CUDA, AMD de la liste officielle
  de ROCm avec ROCm complet), « Possible avec réglage de compatibilité » (AMD RDNA2 ou RDNA3 hors liste : ``HSA_OVERRIDE_GFX_VERSION``
  déduit de la génération), « Impossible sur cette machine » avec la raison (carte trop ancienne, mémoire insuffisante, aucune carte prise
  en charge) ; taille maximale entraînable en QLoRA 4 bits sur UNE carte (règle écrite : ``(mémoire en Gio − 2,5) / 0,95`` milliards).
- **Activer l'entraînement** : réinstallation officielle AVEC PyTorch pour le bon moteur (CUDA ou ROCm), moteur de conversation reconduit
  (``UNSLOTH_LLAMA_CPP_BACKEND``), variables de compatibilité dans ``unsloth-studio.service.d/rocm.conf``, contrôle final
  ``torch.cuda.is_available()`` et nombre de cartes vues ; en cas d'échec, RETOUR AUTOMATIQUE à l'installation précédente (sans PyTorch) :
  la conversation n'est jamais cassée.
- **Entraîner** : jeu de données validé dans AxiorHub, relu sans suivre de lien puis copié pour le compte ``unsloth`` ; API d'entraînement
  d'Unsloth Studio si elle existe, sinon unité ``systemd-run`` du compte ``unsloth`` (programme de la bibliothèque Unsloth installée,
  aucun code tiers recopié) ; « cette nuit » : minuteur ``systemd-run --on-calendar``. Le modèle de conversation est déchargé pendant
  l'entraînement (l'interface bascule ses rôles sur Ollama).
- **Adopter** : export GGUF (export d'Unsloth), modèle chargé pour la conversation avec les réglages F2 ; versions gardées, « Revenir au
  modèle précédent » en un clic ; rien n'est supprimé.

À VÉRIFIER sur une vraie installation : API d'entraînement et d'export d'Unsloth Studio, variable ``UNSLOTH_TORCH_BACKEND`` du script
officiel, chemin de l'interpréteur Python d'Unsloth Studio (``PYTHON_STUDIO``), module d'entraînement en ligne de commande.
"""
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat

PYTHON_STUDIO = PurePosixPath('/opt/unsloth/studio/.venv/bin/python')     # à vérifier
ENTRAINEMENTS = PurePosixPath('/opt/unsloth/entrainement')
JEUX_AXIORHUB = Path('/var/lib/axiorhub-mail-agent/entrainement56119/jeux')
UNITE_ENTRAINEMENT = 'axiorhub-unsloth-entrainement'
MEMOIRE_MIN_GIO = 8
CONTROLE_TORCH = 'import torch;print(torch.cuda.is_available(), torch.cuda.device_count())'


def milliards_max(vram_octets):
    """Plus grand modèle entraînable en QLoRA 4 bits sur une carte : ``(Gio − 2,5) / 0,95`` milliards de paramètres (règle écrite, prudente :
    poids 4 bits, adaptateurs LoRA, états de l'optimiseur et activations à séquence moyenne) ; 16 Gio → 14 milliards."""
    gio = float(vram_octets or 0) / 1024 ** 3
    return max(0, int((gio - 2.5) / 0.95))


def capacite(R, machine):
    """Verdict par carte et verdict d'ensemble (meilleure carte) ; lecture seule de la mesure du lanceur."""
    cartes, rocm_ = machine.get('cartes') or [], machine.get('rocm') or {}
    out = []
    for c in cartes:
        v = {'carte': c.get('carte'), 'fabricant': c.get('fabricant'), 'gfx': c.get('gfx') or '', 'vram_total': int(c.get('vram_total') or 0)}
        gio = v['vram_total'] / 1024 ** 3
        if c.get('fabricant') == 'nvidia':
            v.update(verdict='possible' if machine.get('cuda') else 'impossible', raison='' if machine.get('cuda') else 'pilote NVIDIA (CUDA) absent',
                     torch='cuda', hsa='')
        elif c.get('fabricant') == 'amd':
            hsa = R.hsa_override(v['gfx'])
            if hsa is None:
                v.update(verdict='impossible', raison='carte trop ancienne pour ROCm (%s)' % (v['gfx'] or 'architecture inconnue'), torch='', hsa='')
            elif hsa == '':
                complet = rocm_.get('complet')
                v.update(verdict='possible' if complet else 'impossible', raison='' if complet else 'ROCm absent ou incomplet', torch='rocm', hsa='')
            else:
                v.update(verdict='compatibilite', raison='architecture %s hors de la liste officielle de ROCm' % v['gfx'], torch='rocm', hsa=hsa)
        else:
            v.update(verdict='impossible', raison='carte sans prise en charge de l’entraînement', torch='', hsa='')
        if v['verdict'] != 'impossible' and gio < MEMOIRE_MIN_GIO:
            v.update(verdict='impossible', raison='mémoire insuffisante (%.0f Go, %d Go au moins)' % (gio, MEMOIRE_MIN_GIO))
        v['milliards_max'] = milliards_max(v['vram_total']) if v['verdict'] != 'impossible' else 0
        out.append(v)
    rang = {'possible': 2, 'compatibilite': 1, 'impossible': 0}
    meilleure = max(out, key=lambda v: (rang[v['verdict']], v['vram_total']), default=None)
    if meilleure is None:
        return {'cartes': [], 'verdict': 'impossible', 'raison': 'aucune carte graphique', 'milliards_max': 0, 'torch': '', 'hsa': '', 'gfx': ''}
    return {'cartes': out, 'verdict': meilleure['verdict'], 'raison': meilleure['raison'], 'milliards_max': meilleure['milliards_max'],
            'torch': meilleure.get('torch', ''), 'hsa': meilleure.get('hsa', ''), 'gfx': meilleure['gfx']}


def _controle_torch(R, systeme):
    code, sortie = systeme.lancer(['runuser', '-u', R.COMPTE, '--', str(PYTHON_STUDIO), '-c', CONTROLE_TORCH],
                                  env={'UNSLOTH_STUDIO_HOME': str(R.STUDIO), 'HOME': str(R.HOME)}, delai=300)
    m = re.search(r'\b(True|False)\s+(\d+)', sortie or '')
    return (code == 0 and bool(m) and m.group(1) == 'True'), (int(m.group(2)) if m else 0)


def activer(R, systeme, prive, etape, annule):
    if not prive.get('installe'):
        raise R.Refus('unsloth_non_installe')
    machine = (prive.get('recapitulatif') or {}).get('machine') or R.mesurer(systeme, avec_ports=False)
    cap = capacite(R, machine)
    prive = dict(prive)
    if cap['verdict'] == 'impossible':
        prive['entrainement'] = {'etat': 'impossible', 'raison': cap['raison']}
        raise R.Refus('entrainement_impossible', prive)
    moteur = prive.get('moteur') or machine.get('moteur') or 'cpu'
    conf = R.UNITE_D / 'rocm.conf'
    if cap['hsa']:
        etape('Réglage de compatibilité : HSA_OVERRIDE_GFX_VERSION=%s (%s)' % (cap['hsa'], cap['gfx']))
        R._ecrire_systeme(systeme, conf, R.contenu_rocm(cap['gfx']))
    etape('Réinstallation officielle avec PyTorch (%s), moteur de conversation %s reconduit' % (cap['torch'].upper(), moteur))
    code, _ = R._lancer_script(systeme, moteur, entrainement=True, torch=cap['torch'])
    ok, vues = False, 0
    if code == 0:
        systeme.lancer(['systemctl', 'daemon-reload'])
        systeme.lancer(['systemctl', 'restart', R.NOM_UNITE])
        etape('Contrôle final : PyTorch voit-il les cartes ?')
        ok, vues = _controle_torch(R, systeme)
    if not ok:
        etape('Échec : retour automatique à l’installation précédente (sans PyTorch)')
        p = systeme.chemin(conf)
        if p.is_file() and not p.is_symlink():
            p.unlink()
        R._lancer_script(systeme, moteur)
        systeme.lancer(['systemctl', 'daemon-reload'])
        systeme.lancer(['systemctl', 'restart', R.NOM_UNITE])
        R._attendre_service(systeme, prive['port'], 120)
        prive['entrainement'] = {'etat': 'impossible', 'raison': 'PyTorch ne voit pas les cartes après l’installation' if code == 0
                                 else 'installation avec PyTorch échouée', 'retour_effectue': True}
        raise R.Refus('entrainement_impossible', prive)
    R._attendre_service(systeme, prive['port'], 120)
    prive['entrainement'] = {'etat': 'active', 'cartes_vues': vues, 'torch': cap['torch'], 'hsa': cap['hsa'], 'le': R.maintenant()}
    etape('Entraînement activé : %d carte(s) vue(s) par PyTorch' % vues)
    return prive


def _lire_jeu(jeu, racine=None):
    """Jeu validé par AxiorHub (``train.jsonl``) relu sans suivre de lien ; rend les octets ou lève ``Refus``."""
    base = Path(racine or JEUX_AXIORHUB) / jeu / 'train.jsonl'
    try:
        st = os.lstat(str(base))
        if not stat.S_ISREG(st.st_mode) or st.st_size > 200_000_000:
            raise OSError
        fd = os.open(str(base), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(fd, 'rb') as f:
            return f.read(200_000_001)
    except OSError:
        return None


def entrainer(R, systeme, prive, demande, etape, annule, cle, racine_jeux=None):
    ent = dict(prive.get('entrainement') or {})
    if ent.get('etat') in ('en_cours', 'pause') and ent.get('voie') == 'api' and cle:   # fin constatée sur Unsloth : un nouvel entraînement est permis
        statut, d = systeme.http('GET', prive['port'], R.API_UNSLOTH['entrainement'][1], None, {'Authorization': 'Bearer ' + cle})
        if statut == 200 and isinstance(d, dict) and d.get('etat') in ('termine', 'echec', 'annule'):
            ent['etat'] = 'termine'
    if ent.get('etat') not in ('active', 'termine', 'annule', 'adopte'):
        raise R.Refus('entrainement_non_active')
    donnees = _lire_jeu(demande['jeu'], racine_jeux or getattr(R, 'JEUX_ENTRAINEMENT', None))
    if donnees is None:
        raise R.Refus('jeu_introuvable')
    versions = list(prive.get('versions_entrainees') or [])
    version = (max([v['version'] for v in versions] or [0]) + 1)
    dossier = ENTRAINEMENTS / ('v%d' % version)
    etape('Jeu de données copié pour le compte « unsloth » (%d octets)' % len(donnees))
    R._ecrire_systeme(systeme, dossier / 'train.jsonl', donnees.decode('utf-8', 'replace'), 0o640)
    systeme.lancer(['chown', '-R', '%s:%s' % (R.COMPTE, R.COMPTE), str(systeme.chemin(ENTRAINEMENTS))])
    reglages = {k: demande[k] for k in ('rang', 'sequence', 'epoques', 'lot', 'taux') if k in demande}
    base = R.CATALOGUE[demande['base']]
    corps = {'base_model': base['depot'].replace('-GGUF', ''), 'dataset_path': str(dossier / 'train.jsonl'), 'output_dir': str(dossier),
             'method': 'qlora', 'load_in_4bit': True, 'lora_r': reglages.get('rang', 16), 'max_seq_length': reglages.get('sequence', 2048),
             'num_epochs': reglages.get('epoques', 2), 'batch_size': reglages.get('lot', 2), 'learning_rate': reglages.get('taux', 2e-4)}
    u = R.Unsloth(systeme, prive['port'])
    if cle:
        etape('Modèle de conversation déchargé pendant l’entraînement')
        u.decharger(cle)
    nuit = demande.get('nuit') is True
    debut = demande.get('debut', '22:00') if nuit else ''
    voie = ''
    if not nuit and cle:
        statut, _ = u._appel('entrainer', corps, cle)
        voie = 'api' if statut in (200, 201, 202) else ''
    if not voie:
        args = ['systemd-run', '--unit=%s-v%d' % (UNITE_ENTRAINEMENT, version), '--uid=%s' % R.COMPTE, '--gid=%s' % R.COMPTE,
                '--setenv=UNSLOTH_STUDIO_HOME=%s' % R.STUDIO, '--setenv=HOME=%s' % R.HOME]
        if nuit:
            args.append('--on-calendar=*-*-* %s:00' % debut)
        args += [str(PYTHON_STUDIO), '-m', 'unsloth_cli.train', '--config', str(dossier / 'reglages.json')]
        R._ecrire_systeme(systeme, dossier / 'reglages.json', json.dumps(corps, indent=1), 0o640)
        code, _ = systeme.lancer(args)
        if code != 0:
            raise R.Refus('entrainement_non_lance')
        voie = 'programme' if nuit else 'service'
    etape('Entraînement %s : %s, QLoRA rang %s, %s époque(s)' % ('programmé à %s' % debut if nuit else 'lancé', base['nom'],
                                                                 corps['lora_r'], corps['num_epochs']))
    versions.append({'version': version, 'base': demande['base'], 'jeu': demande['jeu'], 'reglages': reglages, 'le': R.maintenant(), 'etat': 'en_cours'})
    prive = dict(prive, versions_entrainees=versions)
    prive['entrainement'] = dict(ent, etat='programme' if nuit else 'en_cours', version=version, voie=voie, debut=debut, fin=demande.get('fin', '06:00') if nuit else '')
    return prive


def piloter(R, systeme, prive, action, etape, cle):
    ent = dict(prive.get('entrainement') or {})
    if ent.get('etat') not in ('en_cours', 'programme', 'pause'):
        raise R.Refus('aucun_entrainement')
    unite = '%s-v%d' % (UNITE_ENTRAINEMENT, int(ent.get('version') or 0))
    if action == 'entrainement_annuler':
        etape('Entraînement annulé (les fichiers sont gardés)')
        if ent.get('voie') == 'api' and cle:
            R.Unsloth(systeme, prive['port']).s.http('POST', prive['port'], '/api/train/stop', {}, {'Authorization': 'Bearer ' + cle})
        systeme.lancer(['systemctl', 'stop', unite + '.service', unite + '.timer'])
        ent['etat'] = 'annule'
    else:
        signal = 'SIGSTOP' if action == 'entrainement_pause' else 'SIGCONT'
        etape('Entraînement %s' % ('mis en pause' if signal == 'SIGSTOP' else 'repris'))
        if ent.get('voie') == 'api' and cle:
            R.Unsloth(systeme, prive['port']).s.http('POST', prive['port'], '/api/train/%s' % ('pause' if signal == 'SIGSTOP' else 'resume'), {},
                                                     {'Authorization': 'Bearer ' + cle})
        else:
            systeme.lancer(['systemctl', 'kill', '-s', signal, unite + '.service'])
        ent['etat'] = 'pause' if signal == 'SIGSTOP' else 'en_cours'
    return dict(prive, entrainement=ent)


def adopter(R, systeme, prive, demande, etape, annule, cle):
    versions = list(prive.get('versions_entrainees') or [])
    v = next((x for x in versions if x['version'] == demande['version']), None)
    if v is None:
        raise R.Refus('version_inconnue')
    dossier = ENTRAINEMENTS / ('v%d' % v['version'])
    gguf = dossier / ('cabinet-v%d.gguf' % v['version'])
    etape('Export du modèle entraîné au format GGUF (export d’Unsloth)')
    ok = False
    if cle:
        statut, _ = R.Unsloth(systeme, prive['port'])._appel('exporter', {'output_dir': str(dossier), 'quantization': 'q4_k_m',
                                                                         'file_name': gguf.name}, cle)
        ok = statut in (200, 201)
    if not ok:
        code, _ = systeme.lancer(['runuser', '-u', R.COMPTE, '--', str(PYTHON_STUDIO), '-m', 'unsloth_cli.export', '--dir', str(dossier),
                                  '--gguf', 'q4_k_m'])
        if code != 0:
            raise R.Refus('export_impossible')
    precedent = prive.get('modele_adopte')
    for x in versions:
        if x['version'] == v['version']:
            x['etat'] = 'adopte'
    prive = dict(prive, versions_entrainees=versions, modele_adopte={'version': v['version'], 'fichier': str(gguf), 'base': v['base'],
                                                                     'precedent': precedent, 'le': R.maintenant()})
    prive['entrainement'] = dict(prive.get('entrainement') or {}, etat='adopte')
    etape('Modèle entraîné v%d chargé pour la conversation' % v['version'])
    return _recharger(R, systeme, prive, etape, annule, cle)


def revenir(R, systeme, prive, etape, annule, cle):
    actuel = prive.get('modele_adopte')
    if not actuel:
        raise R.Refus('aucun_modele_adopte')
    precedent = actuel.get('precedent')
    prive = dict(prive, modele_adopte=precedent)
    etape('Retour au modèle précédent : %s' % ('v%d' % precedent['version'] if precedent else 'modèle de base du catalogue'))
    return _recharger(R, systeme, prive, etape, annule, cle)


def _recharger(R, systeme, prive, etape, annule, cle):
    adopte = prive.get('modele_adopte')
    if adopte and cle:
        R.Unsloth(systeme, prive['port']).charger(cle, [adopte['fichier']], dict(prive.get('reglages') or {'contexte': 32768, 'cache': 'q8_0', 'creneaux': 1}))
        return prive
    return R.charger_et_mesurer(systeme, prive, etape, annule, cle, liberer=False)


def traiter(R, systeme, demande, prive, etape, annule, cle):
    action = demande['action']
    if action == 'activer_entrainement':
        return activer(R, systeme, prive, etape, annule)
    if action == 'entrainer':
        return entrainer(R, systeme, prive, demande, etape, annule, cle)
    if action in ('entrainement_pause', 'entrainement_reprendre', 'entrainement_annuler'):
        return piloter(R, systeme, prive, action, etape, cle)
    if action == 'adopter':
        return adopter(R, systeme, prive, demande, etape, annule, cle)
    if action == 'revenir_modele':
        return revenir(R, systeme, prive, etape, annule, cle)
    raise R.Refus('action_inconnue')
