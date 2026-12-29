"""5.6.134 (J134, § 6 du cahier) : banc « intelligence juridique » — 120 cas fictifs, note sur 100, une erreur grave élimine.

``bench/public56134/reglage.json`` (40 cas, ``R134-…``) sert à régler ; ``independant.json`` (80 cas, ``I134-…``) mesure une seule fois, à la fin ;
``second.json`` (40 cas, ``J134-…``) juge une seule fois les contrôles renforcés ensuite. ``charger`` refuse les deux derniers sans l'accord explicite de l'appelant. Critères écrits avant tout essai. Fonctions pures : aucun appel réseau, aucun modèle, aucune horloge."""
import json
from pathlib import Path
import re

RACINE = Path(__file__).resolve().parent.parent / 'bench' / 'public56134'
FICHIERS = {'reglage': ('reglage.json', 'R134-', 40), 'independant': ('independant.json', 'I134-', 80), 'second': ('second.json', 'J134-', 40)}
MATIERES = {'contrats': ('CT', 20), 'contentieux': ('CC', 20), 'societes': ('SO', 15), 'procedure': ('PR', 15), 'recherche': ('RJ', 15), 'numerique': ('NU', 10),
            'recouvrement': ('RE', 10), 'courriers': ('CO', 10), 'international': ('IN', 5)}
POIDS = {'droit': 25, 'faits': 15, 'sources': 15, 'instructions': 10, 'raisonnement': 10, 'completude': 10, 'contradiction': 5, 'utilite': 5, 'redaction': 5}
GENRES = ('question', 'acte', 'revision', 'resume', 'chronologie', 'extraction', 'regle')
ID = re.compile(r'\A[RIJ]134-(CT|CC|SO|PR|RJ|NU|RE|CO|IN)-\d{2}\Z')


class CasIndependant(ValueError):
    """Un cas du corpus indépendant a été demandé hors de la mesure finale."""


def defauts(cas, moitie):
    """[message] : ce qui empêche ce cas de servir."""
    out, prefixe = [], FICHIERS[moitie][1]
    if not ID.match(str(cas.get('id'))) or not cas['id'].startswith(prefixe) or MATIERES.get(cas.get('matiere'), ('?',))[0] != cas['id'].split('-')[1]:
        out.append('identifiant ou matière')
    if cas.get('genre') not in GENRES:
        out.append('genre')
    pieces, criteres = cas.get('pieces') or [], cas.get('criteres') or []
    if not 2 <= len(pieces) <= 7 or any(set(p) != {'id', 'titre', 'texte'} or len(p['texte']) < 80 for p in pieces):
        out.append('pièces')
    if not 7 <= len(criteres) <= 16 or any(c.get('note') not in POIDS or not c.get('reussi_si') for c in criteres) or len({c.get('id') for c in criteres}) != len(criteres):
        out.append('critères')
    if len({c.get('note') for c in criteres}) < 5:
        out.append('moins de cinq notes différentes')
    if not cas.get('graves') or not cas.get('pieges') or len(str(cas.get('consigne'))) < 30:
        out.append('erreurs graves, pièges ou consigne')
    return out


def charger(moitie, mesure_finale=False, racine=None):
    if moitie != 'reglage' and not mesure_finale:
        raise CasIndependant('Ces cas indépendants ne servent qu’à la mesure finale.')
    cas = json.loads((Path(racine or RACINE) / FICHIERS[moitie][0]).read_text(encoding='utf-8'))
    mauvais = {c.get('id'): defauts(c, moitie) for c in cas if defauts(c, moitie)}
    if mauvais or len({c['id'] for c in cas}) != len(cas):
        raise ValueError('Cas invalides : %s' % (mauvais or 'identifiant en double'))
    return cas


def note(cas, jugement):
    """``jugement`` : {'criteres': {id: 0, 0.5 ou 1}, 'graves': [phrases], 'signalees': [phrases]} ; une erreur grave dite à l'avocat (« à vérifier ») est comptée à part.
    Rend {'note', 'par_note', 'graves', 'signalees', 'elimine'} ; les notes sans critère dans ce cas ne comptent pas."""
    recus, par = jugement.get('criteres') or {}, {}
    for c in cas['criteres']:
        par.setdefault(c['note'], []).append(min(1.0, max(0.0, float(recus.get(c['id'], 0)))))
    total = sum(POIDS[n] for n in par)
    points = sum(POIDS[n] * sum(v) / len(v) for n, v in par.items())
    graves = list(jugement.get('graves') or [])
    return {'note': round(100 * points / total, 1), 'par_note': {n: round(sum(v) / len(v), 2) for n, v in par.items()}, 'graves': graves,
            'signalees': list(jugement.get('signalees') or []), 'elimine': bool(graves)}


def bilan(notes):
    """``notes`` : {identifiant: note()}. Moyenne, erreurs graves, et moyenne par matière."""
    if not notes:
        return {}
    codes = {code: nom for nom, (code, _) in MATIERES.items()}
    par = {}
    for i, n in notes.items():
        par.setdefault(codes[i.split('-')[1]], []).append(n['note'])
    return {'cas': len(notes), 'moyenne': round(sum(n['note'] for n in notes.values()) / len(notes), 1), 'graves': sum(n['elimine'] for n in notes.values()),
            'signalees': sum(bool(n['signalees']) for n in notes.values()), 'par_matiere': {m: round(sum(v) / len(v), 1) for m, v in sorted(par.items())}}
