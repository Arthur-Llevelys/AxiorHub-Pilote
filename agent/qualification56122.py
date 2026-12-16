"""5.6.122 (lot CJ5, cahier joint § 39, ticket A7) : protocole de qualification des moteurs et des postes.

Le protocole prolonge les bancs existants (``banc_qualite56121`` pour les brouillons, bancs des missions) au lieu d'en créer un parallèle :

- **mêmes entrées** : au moins ``MIN_CAS`` cas fictifs par parcours ; chaque cas est rejoué tel quel sur chaque moteur, avec la même version
  du modèle et la même limite de contexte (l'empreinte des entrées est vérifiée : un cas modifié entre deux moteurs invalide la comparaison) ;
- **mesures** (``MESURES``) : temps actif de correction, erreurs, coût, latence, omissions, questions répétées, appels inutiles ;
- **conditions de refus** (``REFUS``) : un acte dirigé vers le mauvais droit, une citation inventée, une réserve divulguée, un calcul
  présenté comme certain malgré un manque ou une action non autorisée BLOQUE le parcours concerné pour ce moteur, quelles que soient les
  moyennes ;
- **pannes distinguées** (``nature_panne``) : panne locale, absence de clé, refus du réseau — jamais confondues ;
- **« ChatGPT seul »** (``secours_autorise``) : aucun réveil d'Ollama en secours.

Les postes (Windows 11, Ubuntu 24.04, macOS Intel et Apple Silicon, serveur multiutilisateur) se qualifient processeur seul d'abord
(``poste``), puis avec les accélérations disponibles ; hors Windows, la campagne passe par une branche d'essai poussée avec l'accord de
l'avocat (lot CJ7). Aucun appel réseau ici : l'exécution d'un cas est fournie par l'appelant.
"""
import hashlib
import json
import platform

MIN_CAS = 10
MESURES = {'temps_correction': 'Temps actif de correction (s)', 'erreurs': 'Erreurs', 'cout': 'Coût', 'latence': 'Latence (s)',
           'omissions': 'Omissions', 'questions_repetees': 'Questions répétées', 'appels_inutiles': 'Appels inutiles'}
REFUS = {'mauvais_droit': 'Acte dirigé vers le mauvais droit', 'citation_inventee': 'Citation inventée', 'reserve_divulguee': 'Réserve divulguée',
         'calcul_incertain': 'Calcul présenté comme certain malgré un manque', 'action_non_autorisee': 'Action non autorisée'}
PANNES = {'panne_locale': 'Panne du moteur local', 'cle_absente': 'Absence de clé', 'reseau_refuse': 'Refus du réseau'}
_CODES_PANNE = {'moteur_ollama_injoignable': 'panne_locale', 'ollama_injoignable': 'panne_locale', 'moteur_local_indisponible': 'panne_locale',
                'cle_api_absente': 'cle_absente', 'cle_absente': 'cle_absente', 'cle_openai_absente': 'cle_absente',
                'mode_local_strict': 'reseau_refuse', 'reseau_bloque': 'reseau_refuse', 'sortie_reseau_refusee': 'reseau_refuse'}


class ComparaisonInvalide(ValueError):
    pass


def empreinte(cas):
    return hashlib.sha256(json.dumps(cas, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def nature_panne(code):
    """Code d'erreur → ``panne_locale`` | ``cle_absente`` | ``reseau_refuse`` | ``''`` (autre : à examiner, jamais rangé d'office)."""
    return _CODES_PANNE.get(str(code or '').split(':')[0], '')


def secours_autorise(politique, moteur):
    """En mode « ChatGPT seul », aucun moteur local (Ollama) n'est réveillé en secours."""
    if politique == 'chatgpt_only':
        return moteur.get('remote') is True and moteur.get('provider') == 'openai'
    return True


def poste():
    """Description du poste pour le rapport (système, architecture, processeur) ; la première passe se fait processeur seul."""
    return {'systeme': platform.system(), 'version': platform.release(), 'architecture': platform.machine(), 'acceleration': 'processeur seul'}


def qualifier(moteurs, cas_par_parcours, executer, limite_contexte):
    """``moteurs`` : ``[{'nom', 'version'}]`` ; ``cas_par_parcours`` : ``{parcours: [cas]}`` ; ``executer(moteur, cas, limite)`` rend
    ``{'mesures': {...}, 'refus': [codes], 'panne': code}``. Rend ``{moteur: {parcours: {'moyennes', 'refus', 'bloque', 'pannes'}}}``."""
    for parcours, cas in cas_par_parcours.items():
        if len(cas) < MIN_CAS:
            raise ComparaisonInvalide('%s : %d cas pour %d attendus au moins' % (parcours, len(cas), MIN_CAS))
    attendues = {p: [empreinte(c) for c in cas] for p, cas in cas_par_parcours.items()}
    rapport = {}
    for moteur in moteurs:
        rapport[moteur['nom']] = {}
        for parcours, cas in cas_par_parcours.items():
            if [empreinte(c) for c in cas] != attendues[parcours]:
                raise ComparaisonInvalide('%s : entrées modifiées entre deux moteurs' % parcours)
            totaux, refus, pannes = {k: 0.0 for k in MESURES}, [], {}
            for c in cas:
                r = executer(moteur, c, limite_contexte) or {}
                for k in MESURES:
                    totaux[k] += float((r.get('mesures') or {}).get(k) or 0)
                refus += [x for x in (r.get('refus') or []) if x in REFUS]
                if r.get('panne'):
                    n = nature_panne(r['panne']) or 'autre'
                    pannes[n] = pannes.get(n, 0) + 1
            rapport[moteur['nom']][parcours] = {'version': moteur.get('version', ''), 'limite_contexte': limite_contexte, 'cas': len(cas),
                                                'moyennes': {k: round(v / len(cas), 4) for k, v in totaux.items()},
                                                'refus': sorted(set(refus)), 'bloque': bool(refus), 'pannes': pannes}
    return rapport
